FROM archlinux:latest

RUN ["bash", "-c", "cat <<'EOF' > /etc/pacman.d/mirrorlist\nServer = https://mirrors.tuna.tsinghua.edu.cn/archlinux/$repo/os/$arch\nEOF"]

RUN pacman -Syu --noconfirm --needed \
    base-devel sudo opendoas diffutils grub zsh git htop nvme-cli pipewire-audio \
    && useradd -m builder \
    && printf '%s\n' 'builder ALL=(ALL) NOPASSWD: /usr/bin/pacman' > /etc/sudoers.d/99-builder

USER builder
WORKDIR /home/builder
RUN git clone https://aur.archlinux.org/powershell-bin.git \
    && cd powershell-bin \
    && makepkg -si --noconfirm --needed

RUN git clone https://aur.archlinux.org/oh-my-posh-bin.git \
    && cd oh-my-posh-bin \
    && makepkg -si --noconfirm --needed

USER root
WORKDIR /
RUN rm -f /etc/sudoers.d/99-builder && userdel -r builder

CMD ["/bin/bash"]
