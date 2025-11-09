#!/usr/bin/env bash
#
# VideoMagic Pro - Ultimate Video Processing Suite (Bash Version)
# Combines features from all your video processing scripts
#
# Usage: ./video-magic.sh input.mp4 [options]
#

set -euo pipefail

# ============================================================================
# CONFIGURATION
# ============================================================================

VERSION="1.0.0"
DEFAULT_CROP_PERCENT=8
YOUTUBE_BITRATE="12M"
YOUTUBE_MAX_BITRATE="15M"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
MAGENTA='\033[0;35m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m'

# Unique ID generation
ADJECTIVES=("Swift" "Rapid" "Ultra" "Mega" "Epic" "Prime" "Alpha" "Omega" "Nexus" "Vertex" "Quantum" "Cyber" "Neon" "Turbo" "Hyper" "Max")
NOUNS=("Strike" "Blast" "Rush" "Wave" "Storm" "Flash" "Pulse" "Core" "Edge" "Peak" "Apex" "Zenith" "Phoenix" "Titan" "Vortex" "Matrix")

# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

print_banner() {
    echo -e "${CYAN}${BOLD}"
    echo "╔═══════════════════════════════════════════════════════════╗"
    echo "║           VideoMagic Pro v${VERSION} - Bash Edition          ║"
    echo "║         Ultimate Video Processing Suite                  ║"
    echo "╚═══════════════════════════════════════════════════════════╝"
    echo -e "${NC}"
}

log_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

log_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

log_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

generate_unique_id() {
    local adj="${ADJECTIVES[$RANDOM % ${#ADJECTIVES[@]}]}"
    local noun="${NOUNS[$RANDOM % ${#NOUNS[@]}]}"
    echo "${adj}${noun}"
}

check_dependencies() {
    local missing=()

    if ! command -v ffmpeg &>/dev/null; then
        missing+=("ffmpeg")
    fi

    if ! command -v ffprobe &>/dev/null; then
        missing+=("ffprobe")
    fi

    if [ ${#missing[@]} -gt 0 ]; then
        log_error "Missing dependencies: ${missing[*]}"
        log_info "Install with: sudo apt install ffmpeg (Ubuntu/Debian)"
        log_info "            or: brew install ffmpeg (macOS)"
        exit 1
    fi
}

detect_encoder() {
    local encoders=$(ffmpeg -hide_banner -encoders 2>/dev/null || echo "")

    if echo "$encoders" | grep -q "h264_nvenc"; then
        log_success "NVIDIA NVENC detected"
        echo "nvenc"
    else
        log_warn "No GPU encoder found, using CPU (x264)"
        echo "x264"
    fi
}

get_video_info() {
    local file="$1"
    local json=$(ffprobe -v quiet -print_format json -show_format -show_streams "$file" 2>/dev/null)

    if [ -z "$json" ]; then
        log_error "Failed to analyze video: $file"
        exit 1
    fi

    # Extract info using python if available, otherwise use basic parsing
    if command -v python3 &>/dev/null; then
        python3 -c "
import json, sys
data = json.loads('''$json''')
video = next((s for s in data['streams'] if s['codec_type'] == 'video'), None)
if video:
    print(f\"{video['width']}x{video['height']}\")
    print(f\"{data['format']['duration']}\")
    print(f\"{video.get('r_frame_rate', '60/1')}\")
"
    else
        # Basic parsing
        echo "$json" | grep -o '"width":[0-9]*' | head -1 | cut -d: -f2
        echo "$json" | grep -o '"duration":"[^"]*"' | head -1 | cut -d'"' -f4
        echo "60"
    fi
}

monitor_ffmpeg() {
    local logfile=$1
    local total_frames=$2
    local label=$3
    local width=50

    echo -ne "${CYAN}${label}${NC}\n"

    while true; do
        if [ -f "$logfile" ]; then
            local current_frame=$(grep -oP 'frame=\s*\K\d+' "$logfile" 2>/dev/null | tail -1)
            local speed=$(grep -oP 'speed=\s*\K[0-9.]+x' "$logfile" 2>/dev/null | tail -1)

            if [ -n "$current_frame" ] && [ "$total_frames" -gt 0 ]; then
                local progress=$((current_frame * 100 / total_frames))
                local filled=$((progress * width / 100))
                local empty=$((width - filled))

                printf "\r${BOLD}["
                printf "%${filled}s" | tr ' ' '█'
                printf "%${empty}s" | tr ' ' '░'
                printf "] %3d%% (%d/%d) ${YELLOW}[%s]${NC}" $progress $current_frame $total_frames "${speed:-...}"
            fi
        fi

        if ! pgrep -f "ffmpeg.*$logfile" >/dev/null; then
            printf "\r${BOLD}["
            printf "%${width}s" | tr ' ' '█'
            printf "] 100%% Complete!${NC}\n"
            break
        fi

        sleep 0.3
    done
}

get_duration() {
    ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "$1" 2>/dev/null | cut -d. -f1
}

get_video_dimensions() {
    ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=s=x:p=0 "$1" 2>/dev/null
}

# ============================================================================
# PROCESSING FUNCTIONS
# ============================================================================

build_encoder_args() {
    local encoder=$1
    local preset=$2

    if [ "$encoder" = "nvenc" ]; then
        echo "-c:v h264_nvenc -preset p4 -profile:v high -rc vbr_hq -cq 19 -b:v $YOUTUBE_BITRATE -maxrate $YOUTUBE_MAX_BITRATE -bufsize 24M -pix_fmt yuv420p -g 120 -bf 2"
    else
        local crf="18"
        local preset_name="slow"

        if [ "$preset" = "balanced" ]; then
            crf="20"
            preset_name="medium"
        elif [ "$preset" = "fast" ]; then
            crf="23"
            preset_name="fast"
        fi

        echo "-c:v libx264 -preset $preset_name -crf $crf -pix_fmt yuv420p -g 120 -bf 2 -maxrate $YOUTUBE_MAX_BITRATE -bufsize 24M"
    fi
}

process_base() {
    local input=$1
    local output=$2
    local crop_percent=$3
    local encoder=$4
    local preset=$5

    log_info "Processing base (crop + enhance)..."

    # Get video dimensions
    local dimensions=$(get_video_dimensions "$input")
    local width=$(echo $dimensions | cut -d'x' -f1)
    local height=$(echo $dimensions | cut -d'x' -f2)
    local duration=$(get_duration "$input" || echo "0")
    local fps=60
    local total_frames=$((duration * fps))

    # Calculate crop
    local keep_fraction=$(echo "scale=4; (100 - $crop_percent * 2) / 100" | bc)
    local crop_width=$(echo "$width * $keep_fraction / 1" | bc)
    local crop_height=$height
    local crop_x=$(( (width - crop_width) / 2 ))

    # Ensure even dimensions
    crop_width=$(( (crop_width / 2) * 2 ))

    log_info "Crop: ${crop_width}x${crop_height} from ${width}x${height} (keeping $((100 - crop_percent * 2))%)"

    # Build filter chain
    local vf="crop=${crop_width}:${crop_height}:${crop_x}:0"
    vf="${vf},scale=1920:1080:flags=lanczos,setsar=1:1"
    vf="${vf},unsharp=5:5:0.5:5:5:0.2"
    vf="${vf},format=yuv420p"
    vf="${vf},fps=60"

    # Build command
    local encoder_args=$(build_encoder_args "$encoder" "$preset")
    local log_file="/tmp/videoma gic_$$.log"

    ffmpeg -hide_banner -y \
        -i "$input" \
        -vf "$vf" \
        $encoder_args \
        -af "loudnorm=I=-16:TP=-1.5:LRA=11" \
        -c:a aac -b:a 192k -ar 48000 \
        -movflags +faststart \
        -progress "$log_file" -nostats "$output" 2>/dev/null &

    monitor_ffmpeg "$log_file" "$total_frames" "  Processing..."
    rm -f "$log_file"

    log_success "Base processing complete"
}

export_aspect() {
    local input=$1
    local output=$2
    local ratio=$3
    local encoder=$4
    local preset=$5

    local crop_filter=""
    local scale_filter=""

    case "$ratio" in
        "16:9")
            crop_filter="crop=w='if(gte(iw/ih,16/9),ih*16/9,iw)':h='if(gte(iw/ih,16/9),ih,iw*9/16)':x='if(gte(iw/ih,16/9),(iw-ih*16/9)/2,0)':y='if(gte(iw/ih,16/9),0,(ih-iw*9/16)/2)'"
            scale_filter="scale=-2:1080:flags=lanczos,setsar=1:1"
            ;;
        "9:16")
            crop_filter="crop=w='if(gte(iw/ih,9/16),ih*9/16,iw)':h='if(gte(iw/ih,9/16),ih,iw*16/9)':x='if(gte(iw/ih,9/16),(iw-ih*9/16)/2,0)':y='if(gte(iw/ih,9/16),0,(ih-iw*16/9)/2)'"
            scale_filter="scale=1080:1920:flags=lanczos,setsar=1:1"
            ;;
        "1:1")
            crop_filter="crop=w='min(iw,ih)':h='min(iw,ih)'"
            scale_filter="scale=1080:1080:flags=lanczos,setsar=1:1"
            ;;
        *)
            log_error "Unknown aspect ratio: $ratio"
            return 1
            ;;
    esac

    log_info "Exporting $ratio aspect ratio..."

    local vf="${crop_filter},${scale_filter}"
    local encoder_args=$(build_encoder_args "$encoder" "$preset")

    ffmpeg -hide_banner -y \
        -i "$input" \
        -vf "$vf" \
        $encoder_args \
        -af "loudnorm=I=-16:TP=-1.5:LRA=11" \
        -c:a aac -b:a 192k \
        -movflags +faststart \
        "$output" 2>&1 | grep -E '(frame=|size=|time=|speed=)' || true

    log_success "Export complete: $output"
}

# ============================================================================
# MAIN
# ============================================================================

show_usage() {
    cat <<EOF
Usage: $0 <input.mp4> [options]

Options:
    -o, --output DIR          Output directory (default: same as input)
    -c, --crop N              Crop percentage (default: $DEFAULT_CROP_PERCENT)
    -p, --preset NAME         Encoding preset: quality|balanced|fast (default: quality)
    --youtube                 Export for YouTube (16:9 1080p)
    --tiktok                  Export for TikTok (9:16 1080x1920)
    --instagram               Export for Instagram (1:1 1080x1080)
    --all                     Export all formats
    -h, --help                Show this help message
    -v, --version             Show version

Examples:
    $0 gameplay.mp4
    $0 gameplay.mp4 --youtube --tiktok
    $0 gameplay.mp4 -c 10 -p balanced
EOF
}

main() {
    # Parse arguments
    local input=""
    local output_dir=""
    local crop_percent=$DEFAULT_CROP_PERCENT
    local preset="quality"
    local export_youtube=false
    local export_tiktok=false
    local export_instagram=false

    while [[ $# -gt 0 ]]; do
        case $1 in
            -h|--help)
                show_usage
                exit 0
                ;;
            -v|--version)
                echo "VideoMagic Pro v$VERSION"
                exit 0
                ;;
            -o|--output)
                output_dir="$2"
                shift 2
                ;;
            -c|--crop)
                crop_percent="$2"
                shift 2
                ;;
            -p|--preset)
                preset="$2"
                shift 2
                ;;
            --youtube)
                export_youtube=true
                shift
                ;;
            --tiktok)
                export_tiktok=true
                shift
                ;;
            --instagram)
                export_instagram=true
                shift
                ;;
            --all)
                export_youtube=true
                export_tiktok=true
                export_instagram=true
                shift
                ;;
            -*)
                log_error "Unknown option: $1"
                show_usage
                exit 1
                ;;
            *)
                if [ -z "$input" ]; then
                    input="$1"
                else
                    log_error "Multiple input files not supported"
                    exit 1
                fi
                shift
                ;;
        esac
    done

    # Validate input
    if [ -z "$input" ]; then
        log_error "No input file specified"
        show_usage
        exit 1
    fi

    if [ ! -f "$input" ]; then
        log_error "Input file not found: $input"
        exit 1
    fi

    # Set output directory
    if [ -z "$output_dir" ]; then
        output_dir=$(dirname "$input")
    fi

    mkdir -p "$output_dir"

    # Show banner
    print_banner

    # Check dependencies
    check_dependencies

    # Detect encoder
    local encoder=$(detect_encoder)

    # Get file info
    local basename=$(basename "$input" .mp4)
    local unique_id=$(generate_unique_id)

    log_info "Input: $input"
    log_info "Preset: $preset | Encoder: $encoder"

    # Create temp directory
    local temp_dir="/tmp/videomagic_$$"
    mkdir -p "$temp_dir"

    # Process base
    local base_file="$temp_dir/base.mp4"
    local start_time=$(date +%s)

    process_base "$input" "$base_file" "$crop_percent" "$encoder" "$preset"

    # Export formats
    local outputs=()

    if [ "$export_youtube" = true ]; then
        local yt_output="$output_dir/${basename}_${unique_id}_YT1080p.mp4"
        export_aspect "$base_file" "$yt_output" "16:9" "$encoder" "$preset"
        outputs+=("$yt_output")
    fi

    if [ "$export_tiktok" = true ]; then
        local tt_output="$output_dir/${basename}_${unique_id}_TT1080x1920.mp4"
        export_aspect "$base_file" "$tt_output" "9:16" "$encoder" "$preset"
        outputs+=("$tt_output")
    fi

    if [ "$export_instagram" = true ]; then
        local ig_output="$output_dir/${basename}_${unique_id}_IG1080x1080.mp4"
        export_aspect "$base_file" "$ig_output" "1:1" "$encoder" "$preset"
        outputs+=("$ig_output")
    fi

    # If no exports specified, just copy base
    if [ ${#outputs[@]} -eq 0 ]; then
        local final_output="$output_dir/${basename}_${unique_id}_ENHANCED.mp4"
        cp "$base_file" "$final_output"
        outputs+=("$final_output")
    fi

    # Cleanup
    rm -rf "$temp_dir"

    # Show results
    local end_time=$(date +%s)
    local elapsed=$((end_time - start_time))

    echo ""
    log_success "Processing complete in ${elapsed}s"
    echo ""
    echo -e "${BOLD}Output files:${NC}"

    for output in "${outputs[@]}"; do
        local size=$(du -h "$output" | cut -f1)
        echo -e "  ${GREEN}✓${NC} $(basename "$output") ($size)"
    done

    echo ""
}

# Run main if executed directly
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    main "$@"
fi
