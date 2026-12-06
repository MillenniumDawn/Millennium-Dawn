# Match the pre-cut commit used by .github/workflows/history-guard.yml.
old_marker=56b0cfc609b39d4d0d4666ec20b9fe0fb3008069
zero=0000000000000000000000000000000000000000

while read -r _local_ref local_oid remote_ref _remote_oid; do
    case "$remote_ref" in
        refs/heads/*) ;;
        *) continue ;;
    esac
    [ "$local_oid" != "$zero" ] || continue

    if [ "$(git rev-parse --is-shallow-repository)" != false ]; then
        echo "pre-push: cannot verify $remote_ref from a shallow or unreadable clone." >&2
        exit 1
    fi
    if ! commits=$(GIT_NO_LAZY_FETCH=1 git --no-replace-objects rev-list "$local_oid"); then
        echo "pre-push: cannot read the history of $remote_ref." >&2
        exit 1
    fi
    case "$commits" in
        *"$old_marker"*)
            echo "pre-push: $remote_ref contains pre-cut Millennium Dawn history." >&2
            echo "Use a post-cut clone and migrate the branch with tools/migrate_branch.sh." >&2
            exit 1
            ;;
    esac
done
