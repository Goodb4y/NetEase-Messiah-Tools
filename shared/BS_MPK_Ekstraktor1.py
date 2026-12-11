# BS_MPK_Ekstraktor1
# SmurF
# Trial Version 1

import struct
import os
import sys
import re
import json
import shutil
import traceback

# Variabel global untuk pustaka lz4
lz4 = None

def decompress_zzz4(data):
    global lz4
    if not data.startswith(b'ZZZ4'): return None
    try:
        if lz4 is None:
            import lz4.block
        uncompressed_size = struct.unpack('<I', data[4:8])[0]
        if uncompressed_size > 150 * 1024 * 1024: return None
        return lz4.block.decompress(data[8:], uncompressed_size=uncompressed_size)
    except Exception:
        return None

def read_mpkinfo(info_filename):
    """Read the .mpkinfo index (a 64-bit LMDB database)."""
    with open(info_filename, 'rb') as f:
        d = f.read()
    if b'!csb.z64' in d[:32]:
        d = d[32:]
    U = struct.unpack_from

    def meta(page):
        base = page * 4096
        if U('<I', d, base + 16)[0] != 0xBEEFC0DE:
            sys.exit("[FATAL] Unknown .mpkinfo format (LMDB signature not found).")
        return U('<Q', d, base + 144)[0], U('<Q', d, base + 128)[0]  # txn id, root page

    def walk(page):
        if page == 0xFFFFFFFFFFFFFFFF:  # empty tree
            return
        base = page * 4096
        flags, lower = U('<HH', d, base + 10)
        for i in range((lower - 16) // 2):
            node = base + U('<H', d, base + 16 + 2 * i)[0]
            lo, hi, node_flags, key_size = U('<HHHH', d, node)
            key = d[node + 8 : node + 8 + key_size]
            if flags & 1:  # branch page
                yield from walk(lo | hi << 16 | node_flags << 32)
            else:          # leaf page
                size, pos = lo | hi << 16, node + 8 + key_size
                if node_flags & 1:  # value stored in overflow pages
                    pos = U('<Q', d, pos)[0] * 4096 + 16
                yield key, d[pos : pos + size]

    root = max(meta(0), meta(1))[1]  # newest of the two meta pages
    entries = []
    for db_name, db_record in walk(root):
        if not db_name.startswith(b'info'):
            continue
        for key, value in walk(U('<Q', db_record, 40)[0]):
            if len(value) != 52:
                continue
            f_len = U('<I', value, 0)[0]
            if not f_len:
                continue
            try: name = key.decode('utf-8')
            except UnicodeDecodeError: name = key.hex()
            entries.append({'raw_name': name, 'length': f_len,
                            'mpk_num': U('<H', value, 8)[0],
                            'offset': U('<I', value, 44)[0]})
    return entries

def extract_archive(base_name, info_filename, output_folder_abs):
    print("\n--- FASE 1: ARCHIVE EXTRACTION ---")
    
    file_entries = read_mpkinfo(info_filename)
            
    total_files = len(file_entries)
    print(f"Found {total_files} entri file. Starting extraction...")
    os.makedirs(output_folder_abs, exist_ok=True)
    
    mpk_handles = {}
    if os.path.exists(f"{base_name}.mpk"): mpk_handles[0] = open(f"{base_name}.mpk", 'rb')
    for num in range(1, 100):
        split_filename = f"{base_name}{num}.mpk"
        if os.path.exists(split_filename): mpk_handles[num] = open(split_filename, 'rb')
        else: break
    
    if not mpk_handles: sys.exit(f"Error: No files '{base_name}.mpk' which can be opened.")
    
    temp_to_raw_map = {}
    missing = {}
    for i, entry in enumerate(file_entries):
        print(f"\r -> Extraction {i+1}/{total_files}...", end="")
        mpk_file = mpk_handles.get(entry['mpk_num'])
        if not mpk_file:
            missing[entry['mpk_num']] = missing.get(entry['mpk_num'], 0) + 1
            continue
        
        mpk_file.seek(entry['offset'])
        file_data = mpk_file.read(entry['length'])
        
        decompressed_data = decompress_zzz4(file_data)
        final_data = decompressed_data if decompressed_data is not None else file_data

        temp_filename = f"temp_{i}.tmp"
        temp_to_raw_map[temp_filename] = entry['raw_name']
        
        with open(os.path.join(output_folder_abs, temp_filename), 'wb') as out_f:
            out_f.write(final_data)

    for handle in mpk_handles.values(): handle.close()
    print("\n -> Initial extraction is complete.")
    for num, count in sorted(missing.items()):
        print(f"[WARNING] '{base_name}{num or ''}.mpk' not available: {count} files skipped.")
    return temp_to_raw_map

def load_json_data(file_path):
    print(f" -> Read map files: {os.path.basename(file_path)}")
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        print(f" -> Loading successful {len(data)} main entry (tipe: {type(data).__name__}).")
        return data
    except Exception as e:
        print(f"[ERROR] Failed to load or parse {os.path.basename(file_path)}: {e}")
        return None

def resolve_files(output_folder_abs, temp_to_raw_map):
    print("\n--- FASE 2: FILE NAME RESOLUTION ---")
    
    packagefilelist_path = os.path.join(os.path.dirname(output_folder_abs), "packagefilelist")
    spike_patchlist_path = os.path.join(os.path.dirname(output_folder_abs), "spike_patchlist_android_astc_512_py3.txt")

    package_data = load_json_data(packagefilelist_path)
    patchlist_data = load_json_data(spike_patchlist_path)
    
    if not package_data and not patchlist_data:
        print("[WARNING] No map file. Using the names stored in the .mpkinfo.")

    print("\n -> Building the final mapping dictionary...")
    final_lookup_map = {}
    if isinstance(patchlist_data, dict):
        for real_name, id_list in patchlist_data.items():
            if isinstance(id_list, list):
                for asset_id in id_list:
                    final_lookup_map[asset_id] = real_name
    
    if isinstance(package_data, dict): final_lookup_map.update(package_data)
    elif isinstance(package_data, list):
        for item_dict in package_data:
            if isinstance(item_dict, dict): final_lookup_map.update(item_dict)

    print(f" -> The final dictionary is built with {len(final_lookup_map)} mapping.")

    print(f"\n--- Starting the move process in the folder '{os.path.basename(output_folder_abs)}' ---")
    
    moved_count = 0
    total_to_process = len(temp_to_raw_map)

    for i, (temp_filename, raw_name) in enumerate(temp_to_raw_map.items()):
        print(f"\r -> Processing {i+1}/{total_to_process}", end="")
        source_path = os.path.join(output_folder_abs, temp_filename)
        if not os.path.exists(source_path): continue

        real_path = final_lookup_map.get(raw_name)
        if real_path: real_path = final_lookup_map.get(real_path, real_path)
        if not real_path: real_path = raw_name if '/' in raw_name else '_unnamed/' + raw_name

        if real_path:
            real_path_clean = real_path.replace(':', '_').replace('?', '_').replace('\\', '/')
            real_path_clean = '/'.join(p for p in real_path_clean.split('/') if p not in ('', '.', '..'))
            destination_path = os.path.join(output_folder_abs, real_path_clean)
            destination_dir = os.path.dirname(destination_path)
            
            try:
                os.makedirs(destination_dir, exist_ok=True)
                shutil.move(source_path, destination_path)
                moved_count += 1
            except Exception as e:
                with open("_resolver_errors.log", "a", encoding="utf-8") as log_file:
                    log_file.write(f"Failed to Move {source_path} -> {destination_path}: {e}\n")

    print(f"\n -> Successfully reorganized {moved_count} file.")

def main():
    try:
        print("==========================================")
        print("=        Blood Strike Unpacker           =")
        print("=              v1 (Trials)               =")
        print("=              By SmurF                  =")
        print("==========================================")

        mpk_filename = input("Enter the main .mpk file name: ").strip()
        output_folder_name = input("Enter the output folder name: ").strip() or f"{mpk_filename.rsplit('.', 1)[0]}_extracted"

        base_name = mpk_filename.rsplit('.', 1)[0]
        info_filename = base_name + ".mpkinfo"
        current_path = os.getcwd()
        output_folder_abs = os.path.join(current_path, output_folder_name)

        if not os.path.exists(info_filename):
            sys.exit(f"[FATAL] File '{info_filename}' not found.")

        # Safety: never delete the working folder, a parent of it, or data without consent
        out_real = os.path.normcase(os.path.realpath(output_folder_abs))
        cwd_real = os.path.normcase(os.path.realpath(current_path))
        if not out_real.startswith(cwd_real.rstrip(os.sep) + os.sep):
            sys.exit("[FATAL] The output folder must be a new subfolder of the current folder.")
        if os.path.exists(output_folder_abs):
            answer = input(f"'{output_folder_name}' already exists and will be DELETED. Type YES to continue: ")
            if answer.strip() != "YES":
                sys.exit("Cancelled.")
            shutil.rmtree(output_folder_abs)
        
        temp_file_map = extract_archive(base_name, info_filename, output_folder_abs)
        
        resolve_files(output_folder_abs, temp_file_map)
        
        remaining_files = len(os.listdir(output_folder_abs))
        print(f"\n\nFINAL EXECUTION COMPLETED! Check the folder '{output_folder_name}'.")
        print(f"Unmapped residual files: {remaining_files}")

    except Exception as e:
        print(f"\nA fatal error occurred: {e}")
        traceback.print_exc()

if __name__ == "__main__":
    try:
        main()
    except SystemExit as e:
        if e.code: print(e.code)
    finally:
        input("\nPress ENTER to close...")