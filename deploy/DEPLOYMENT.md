# Deploying PneumoVision on AWS

These are the steps we followed to put the website and the model on one EC2 server with Docker. The trained checkpoint is stored in a private S3 bucket. The server reads it through an IAM role, so no access keys are copied to the server.

Each step ends with a check. Do not move on until it passes.

## Architecture

```
Browser -> EC2 server (Amazon Linux 2023, m7i-flex.large)
             caddy container: HTTPS on port 443
             pneumovision container: FastAPI and the website on port 8000
             /opt/pneumovision/checkpoints/vit_B_s42.pt (read only)
                  ^
                  | download with the IAM role
           private S3 bucket: checkpoints/vit_B_s42.pt
```

We chose m7i-flex.large because it has 8 GB of RAM and is allowed on the AWS Free plan. The Free plan rejected t3.large. Types with 1 or 2 GB of RAM are too small for the model and the Docker build.

## Step 0. Set up the laptop

Install the AWS CLI and git. On Windows, run the commands up to Step 6 in Git Bash, not PowerShell.

Choose a profile name with no spaces and a bucket name in lowercase, then sign in:

```bash
aws configure set region eu-north-1 --profile your-profile
aws login --region eu-north-1 --profile your-profile
```

Set these values in every new terminal. The last line is only needed in Git Bash.

```bash
export AWS_PROFILE=your-profile
export AWS_REGION=eu-north-1
export BUCKET=your-bucket-name
export MSYS_NO_PATHCONV=1
```

Clone this repository and open the folder:

```bash
git clone https://github.com/Ussefemad1/pneumovision-web.git
cd pneumovision-web
```

Check:

```bash
aws sts get-caller-identity
```

It prints the account and the Arn.

## Step 1. Prepare the checkpoint

The notebook saves one checkpoint per seed. We used vit_B_s42.pt, because seed 42 had the best validation AUROC (0.811). Put the file in the checkpoints folder. Git ignores .pt files, so it will not be committed.

Check:

```bash
ls -l checkpoints/vit_B_s42.pt
sha256sum checkpoints/vit_B_s42.pt
```

Our file is 346414923 bytes. Keep the hash to compare it on the server.

## Step 2. Upload the checkpoint to a private S3 bucket

```bash
aws s3 mb s3://$BUCKET
aws s3api put-public-access-block --bucket $BUCKET --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3 cp checkpoints/vit_B_s42.pt s3://$BUCKET/checkpoints/vit_B_s42.pt
```

Check:

```bash
aws s3 ls s3://$BUCKET/checkpoints/
```

The file is listed with the same size.

## Step 3. Create the IAM role for the server

```bash
sed "s/BUCKET_NAME/$BUCKET/" deploy/s3-read-policy.json > s3-policy.json
aws iam create-role --role-name pneumovision-ec2 --assume-role-policy-document file://deploy/trust-policy.json
aws iam put-role-policy --role-name pneumovision-ec2 --policy-name read-checkpoint --policy-document file://s3-policy.json
aws iam attach-role-policy --role-name pneumovision-ec2 --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
aws iam create-instance-profile --instance-profile-name pneumovision-ec2
aws iam add-role-to-instance-profile --instance-profile-name pneumovision-ec2 --role-name pneumovision-ec2
rm s3-policy.json
```

The role can only read files under checkpoints/ in this bucket. The SSM policy allows a browser terminal from the EC2 console (Session Manager) as a backup if SSH stops working.

Check:

```bash
aws iam get-instance-profile --instance-profile-name pneumovision-ec2 --query 'InstanceProfile.Roles[0].RoleName' --output text
```

It prints pneumovision-ec2. Wait about 15 seconds before Step 5, because a new role needs a moment before it can be used.

## Step 4. Create the security group and the SSH key

```bash
VPC_ID=$(aws ec2 describe-vpcs --filters Name=isDefault,Values=true --query 'Vpcs[0].VpcId' --output text)
SG_ID=$(aws ec2 create-security-group --group-name pneumovision-sg --description "PneumoVision web" --vpc-id $VPC_ID --query GroupId --output text)
MY_IP=$(curl -s https://checkip.amazonaws.com)
aws ec2 authorize-security-group-ingress --group-id $SG_ID --protocol tcp --port 80 --cidr 0.0.0.0/0
aws ec2 authorize-security-group-ingress --group-id $SG_ID --protocol tcp --port 443 --cidr 0.0.0.0/0
aws ec2 authorize-security-group-ingress --group-id $SG_ID --protocol tcp --port 22 --cidr $MY_IP/32
mkdir -p ~/.ssh
aws ec2 create-key-pair --key-name pneumovision-key --key-type ed25519 --query KeyMaterial --output text | tr -d '\r' > ~/.ssh/pneumovision-key.pem
chmod 400 ~/.ssh/pneumovision-key.pem
```

The key is saved outside the repository. Never commit it.

Check:

```bash
echo "VPC=$VPC_ID SG=$SG_ID MY_IP=$MY_IP"
head -1 ~/.ssh/pneumovision-key.pem
```

All three values are filled in, and the last line is the start of an OpenSSH private key.

## Step 5. Launch the server

```bash
AMI=$(aws ssm get-parameter --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64 --query Parameter.Value --output text)
IID=$(aws ec2 run-instances --image-id $AMI --instance-type m7i-flex.large --key-name pneumovision-key --security-group-ids $SG_ID --iam-instance-profile Name=pneumovision-ec2 --block-device-mappings 'DeviceName=/dev/xvda,Ebs={VolumeSize=30,VolumeType=gp3}' --metadata-options HttpTokens=required --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=pneumovision}]' --query 'Instances[0].InstanceId' --output text)
aws ec2 wait instance-status-ok --instance-ids $IID
ALLOC=$(aws ec2 allocate-address --domain vpc --query AllocationId --output text)
aws ec2 associate-address --instance-id $IID --allocation-id $ALLOC
IP=$(aws ec2 describe-addresses --allocation-ids $ALLOC --query 'Addresses[0].PublicIp' --output text)
echo "IID=$IID ALLOC=$ALLOC IP=$IP"
```

The Elastic IP keeps the address the same when the server is stopped and started again.

Check: the last line prints the instance ID, the address allocation ID and the IP. Save all three.

## Step 6. Prepare the server

Connect to the server:

```bash
ssh -i ~/.ssh/pneumovision-key.pem ec2-user@$IP
```

On the server:

```bash
sudo dnf install -y git
git clone https://github.com/Ussefemad1/pneumovision-web.git
cd pneumovision-web
bash scripts/ec2_setup.sh
exit
```

The script installs Docker and adds 2 GB of swap. Connect again with the same ssh command so that Docker works without sudo.

Check, on the server:

```bash
docker run --rm hello-world
free -h
aws sts get-caller-identity
```

Docker prints its greeting, there is about 7.6 GB of memory and 2 GB of swap, and the Arn contains assumed-role/pneumovision-ec2.

## Step 7. Download the checkpoint to the server

```bash
cd ~/pneumovision-web
bash scripts/fetch_checkpoint.sh your-bucket-name
```

Check: the sha256 is the same as in Step 1.

## Step 8. Build and run with HTTPS

We used sslip.io, a free service that turns an IP address into a domain name. For the IP 13.48.15.22 the name is 13-48-15-22.sslip.io. Use your own IP here:

```bash
DOMAIN=13-48-15-22.sslip.io bash scripts/deploy.sh
```

The script builds the image, starts the app, and starts Caddy, which gets the certificate from Let's Encrypt. Without DOMAIN the site runs on plain HTTP.

Check:

```bash
docker exec pneumovision python -m app.check
docker ps
docker logs caddy 2>&1 | grep "certificate obtained"
```

The first command must print 0 missing keys, 0 unexpected keys and PASS. On our server one prediction took 2.75 seconds. Both containers must be up, and the log must show that the certificate was obtained.

## Step 9. Test the website

Open https://your-name.sslip.io and upload a frontal X-ray. The page should show the prediction, the probability, the CLAHE image and the Grad-CAM heatmap. Then upload a PDF. The page should show an error message.

Only upload images that you are allowed to use. The PhysioNet agreement does not allow sharing MIMIC-CXR images with other people or services.

## Updating the website

Push the changes to GitHub, then run on the server:

```bash
cd ~/pneumovision-web
DOMAIN=your-name.sslip.io bash scripts/deploy.sh
```

## Stopping and starting the server

```bash
aws ec2 stop-instances --instance-ids $IID
aws ec2 start-instances --instance-ids $IID
```

The containers start again by themselves. The disk and the Elastic IP still cost a little while the server is stopped.

## Problems we met

| Problem | Fix |
|---|---|
| Credentials not found after aws login | The profile name had a space. Use one word. |
| The AWS CLI cannot find a file under /c/Users | Use a relative path or a path that starts with C:/ |
| Instance type is not eligible for Free Tier | Use m7i-flex.large |
| SSH says error in libcrypto | The key file was saved with Windows line endings. Use the command in Step 4, which removes them. |
| SSH times out | The home IP address changed. Allow the new one for port 22 as in Step 4. |
| Access denied when downloading the checkpoint | The bucket name in the role policy is wrong. Repeat the put-role-policy command in Step 3. |

## Removing everything

```bash
aws ec2 terminate-instances --instance-ids $IID
aws ec2 wait instance-terminated --instance-ids $IID
aws ec2 release-address --allocation-id $ALLOC
aws ec2 delete-security-group --group-id $SG_ID
aws ec2 delete-key-pair --key-name pneumovision-key
aws iam remove-role-from-instance-profile --instance-profile-name pneumovision-ec2 --role-name pneumovision-ec2
aws iam delete-instance-profile --instance-profile-name pneumovision-ec2
aws iam detach-role-policy --role-name pneumovision-ec2 --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
aws iam delete-role-policy --role-name pneumovision-ec2 --policy-name read-checkpoint
aws iam delete-role --role-name pneumovision-ec2
aws s3 rm s3://$BUCKET --recursive
aws s3 rb s3://$BUCKET
```
