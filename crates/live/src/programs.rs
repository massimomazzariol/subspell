//! Programs that play sound, and the process to listen to for one of them.
use ls_core::Result;
use serde_json::{Value, json};
use std::collections::HashMap;
use wasapi::{DeviceEnumerator, Direction};

/// A browser or a player is a tree of processes with one name. Its depth ends the climb if process ids were reused.
const MAX_DEPTH: usize = 16;

/// Process id to parent id and file name in lower case.
type Processes = HashMap<u32, (u32, String)>;

fn processes() -> Result<Processes> {
    use std::ffi::c_void;
    const NAME: usize = 260;
    const PROCESSES: u32 = 2; // TH32CS_SNAPPROCESS
    #[repr(C)]
    struct Entry { size: u32, usage: u32, id: u32, heap: usize, module: u32, threads: u32, parent: u32, priority: i32, flags: u32, name: [u16; NAME] }
    #[link(name = "kernel32")]
    unsafe extern "system" {
        fn CreateToolhelp32Snapshot(flags: u32, process: u32) -> *mut c_void;
        fn Process32FirstW(snapshot: *mut c_void, entry: *mut Entry) -> i32;
        fn Process32NextW(snapshot: *mut c_void, entry: *mut Entry) -> i32;
        fn CloseHandle(handle: *mut c_void) -> i32;
    }
    let mut found = Processes::new();
    // SAFETY: documented Win32 calls, the entry has the layout of PROCESSENTRY32W and says its own size.
    unsafe {
        let snapshot = CreateToolhelp32Snapshot(PROCESSES, 0);
        if snapshot as isize == -1 { return Err(format!("process list: {}", std::io::Error::last_os_error()).into()); }
        let mut entry: Entry = std::mem::zeroed();
        entry.size = size_of::<Entry>() as u32;
        let mut more = Process32FirstW(snapshot, &mut entry);
        while more != 0 {
            let end = entry.name.iter().position(|&c| c == 0).unwrap_or(NAME);
            found.insert(entry.id, (entry.parent, String::from_utf16_lossy(&entry.name[..end]).to_lowercase()));
            more = Process32NextW(snapshot, &mut entry);
        }
        CloseHandle(snapshot);
    }
    Ok(found)
}

/// Processes with a sound session on any output. COM must be ready on this thread.
fn playing() -> Result<Vec<u32>> {
    let mut ids = Vec::new();
    let outputs = DeviceEnumerator::new()?.get_device_collection(Direction::Render)?;
    for i in 0..outputs.get_nbr_devices()? {
        // An output that just disappeared must not hide the others.
        let Ok(sessions) = outputs.get_device_at_index(i).and_then(|d| d.get_iaudiosessionmanager())
            .and_then(|m| m.get_audiosessionenumerator()) else { continue };
        for k in 0..sessions.get_count()? {
            if let Ok(id) = sessions.get_session(k).and_then(|s| s.get_process_id()) && id != 0 && !ids.contains(&id) { ids.push(id); }
        }
    }
    Ok(ids)
}

/// The first process of the program that `id` belongs to: all its sound comes from there or below.
fn root(all: &Processes, mut id: u32) -> u32 {
    for _ in 0..MAX_DEPTH {
        match all.get(&id).and_then(|(parent, name)| all.get(parent).filter(|p| p.1 == *name).map(|_| *parent)) {
            Some(parent) if parent != id => id = parent,
            _ => break,
        }
    }
    id
}

fn choose(all: &Processes, playing: &[u32], name: &str) -> Option<u32> {
    let named = |id: &&u32| all.get(*id).is_some_and(|p| p.1 == name);
    playing.iter().find(named).or_else(|| all.keys().filter(named).min()).map(|&id| root(all, id))
}

/// The process to listen to for a program such as `vlc.exe`: one that plays, or else any. None: it is not open.
pub fn find(name: &str) -> Result<Option<u32>> {
    Ok(choose(&processes()?, &playing()?, &name.to_lowercase()))
}

pub fn alive(id: u32, name: &str) -> bool {
    processes().is_ok_and(|all| all.get(&id).is_some_and(|p| p.1 == name.to_lowercase()))
}

/// Where the file of a process is, or empty if Windows does not tell.
fn path(id: u32) -> String {
    use std::ffi::c_void;
    const LONGEST: usize = 1024;
    const QUERY: u32 = 0x1000; // PROCESS_QUERY_LIMITED_INFORMATION
    #[link(name = "kernel32")]
    unsafe extern "system" {
        fn OpenProcess(access: u32, inherit: i32, id: u32) -> *mut c_void;
        fn QueryFullProcessImageNameW(process: *mut c_void, flags: u32, name: *mut u16, size: *mut u32) -> i32;
        fn CloseHandle(handle: *mut c_void) -> i32;
    }
    let (mut name, mut size) = ([0u16; LONGEST], LONGEST as u32);
    // SAFETY: documented Win32 calls, the size of the buffer goes with it.
    let known = unsafe {
        let process = OpenProcess(QUERY, 0, id);
        if process.is_null() { return String::new(); }
        let known = QueryFullProcessImageNameW(process, 0, name.as_mut_ptr(), &mut size);
        CloseHandle(process);
        known
    };
    if known == 0 { String::new() } else { String::from_utf16_lossy(&name[..size as usize]) }
}

/// Names of the outputs that can be listened to.
pub fn outputs() -> Result<Value> {
    wasapi::initialize_mta().ok()?;
    let all = DeviceEnumerator::new()?.get_device_collection(Direction::Render)?;
    let mut names = Vec::new();
    for i in 0..all.get_nbr_devices()? {
        if let Ok(name) = all.get_device_at_index(i).and_then(|d| d.get_friendlyname()) { names.push(name); }
    }
    Ok(names.into())
}

/// `[{"name": "vlc.exe", "id": 1234, "path": "C:/..."}]`, without this app itself: listening counts as a sound session, too.
pub fn list() -> Result<Value> {
    wasapi::initialize_mta().ok()?;
    let all = processes()?;
    let own = all.get(&std::process::id());
    let app = own.map(|p| p.0);
    let mut names: Vec<_> = own.map(|p| p.1.clone()).into_iter().collect();
    let mut found = Vec::new();
    for id in playing()? {
        if let Some((_, name)) = all.get(&id) && Some(id) != app && !names.contains(name) {
            names.push(name.clone());
            found.push(json!({"name": name, "id": id, "path": path(id)}));
        }
    }
    Ok(found.into())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_whole_program_is_heard_and_not_what_started_it() {
        let all: Processes = [(1, 0, "explorer.exe"), (10, 1, "browser.exe"), (11, 10, "browser.exe"), (12, 11, "browser.exe"),
            (20, 1, "vlc.exe"), (21, 1, "vlc.exe"), (30, 31, "loop.exe"), (31, 30, "loop.exe")]
            .map(|(id, parent, name)| (id, (parent, name.to_string()))).into();
        assert_eq!(choose(&all, &[12], "browser.exe"), Some(10));
        assert_eq!(choose(&all, &[21], "vlc.exe"), Some(21), "the one that plays");
        assert_eq!(choose(&all, &[], "vlc.exe"), Some(20));
        assert_eq!(choose(&all, &[12], "gone.exe"), None);
        assert!(choose(&all, &[30], "loop.exe").is_some(), "reused ids do not hang");
    }
}
