# Deploying PneumoVision on AWS

This guide puts the website and the model on one EC2 machine running Docker. The trained checkpoint is stored in a private S3 bucket and the machine reads it through an IAM role, so no access keys are ever copied to the server.

Each step ends with a checkpoint. Do not move on until the checkpoint passes.

## Architecture

```
Browser  ->  EC2 (Amazon Linux 2023, t3.large)
               Docker: pneumovision container (FastAPI + website, port 8000)
               optional Docker: caddy container (HTTPS on 443)
               /opt/pneumovision/checkpoints/vit_B_s42.pt  (read-only mount)
                    ^
                    | aws s3 cp (IAM role, read only)
             S3 bucket (private): checkpoints/vit_B_s42.pt
```

Why EC2 and not Lambda: the checkpoint is about 346 MB and RAD-DINO needs around 1.5 to 2 GB of RAM on CPU. A small always-on machine gives fast responses with no cold start and is simple to explain in the report.

Why t3.large: 2 vCPU and 8 GB RAM. A t3.medium (4 GB) also works because ec2_setup.sh adds 2 GB swap, but the first load and the Docker build are slower. The free tier t3.micro (1 GB) is too small. Check current prices on the EC2 pricing page and stop the instance when you are not demoing.

## Step 0. On your laptop

You need the AWS CLI with a working profile (from the Agent Toolkit setup, aws login) and git.

Pick a region close to Egypt, for example eu-central-1 (Frankfurt), and set these in your terminal. Every command below uses them.

```bash
export AWS_PROFILE=your-profile-name
export AWS_REGION=eu-central-1
export BUCKET=pneumovision-$(whoami)-$RANDOM
echo $BUCKET
```

Write down the bucket name. If you open a new terminal later, export the same values again.

Checkpoint 0:

```bash
aws sts get-caller-identity
```

It prints your Account and Arn. If it says the token expired, run aws login --profile your-profile-name again.

## Step 1. Get the model checkpoint from Drive

In Google Drive open My Drive / PneumoVision_IP / v2 / v3_matched_clean_raddino and download vit_B_s42.pt. Seed 42 has the best validation AUROC (0.811), which is how the notebook picks the final model.

Checkpoint 1: the file size must be exactly 346414923 bytes. Save the hash, you will compare it on the server.

```bash
ls -l vit_B_s42.pt
sha256sum vit_B_s42.pt
```

On macOS use shasum -a 256 vit_B_s42.pt. On Windows PowerShell use Get-FileHash vit_B_s42.pt.

## Step 2. Upload the checkpoint to a private S3 bucket

```bash
aws s3 mb s3://$BUCKET --region $AWS_REGION
aws s3api put-public-access-block --bucket $BUCKET \
  --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3 cp vit_B_s42.pt s3://$BUCKET/checkpoints/vit_B_s42.pt
```

Checkpoint 2:

```bash
aws s3 ls s3://$BUCKET/checkpoints/
```

You should see vit_B_s42.pt with size 346414923.

## Step 3. Create the GitHub repo and push the code

Create an empty repository on GitHub named pneumovision-web (no README, no license). Then from the project folder:

```bash
git remote add origin https://github.com/Ussefemad1/pneumovision-web.git
git push -u origin main
```

If you keep the repo private, the server will need a GitHub personal access token or a deploy key to clone it. A public repo is easier because the checkpoint is not in git anyway.

Checkpoint 3: the repo page on GitHub shows app, static, scripts, deploy, Dockerfile and README.md, and no .pt file.

## Step 4. IAM role so the machine can read the bucket

From the project folder:

```bash
sed "s/BUCKET_NAME/$BUCKET/" deploy/s3-read-policy.json > /tmp/s3-read-policy.json

aws iam create-role --role-name pneumovision-ec2 \
  --assume-role-policy-document file://deploy/trust-policy.json
aws iam put-role-policy --role-name pneumovision-ec2 \
  --policy-name read-checkpoint --policy-document file:///tmp/s3-read-policy.json
aws iam attach-role-policy --role-name pneumovision-ec2 \
  --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
aws iam create-instance-profile --instance-profile-name pneumovision-ec2
aws iam add-role-to-instance-profile --instance-profile-name pneumovision-ec2 \
  --role-name pneumovision-ec2
```

The role can only read objects under checkpoints/ in your bucket. The SSM policy lets you open a shell from the AWS console (Session Manager) if SSH ever fails.

Checkpoint 4:

```bash
aws iam get-instance-profile --instance-profile-name pneumovision-ec2 \
  --query 'InstanceProfile.Roles[0].RoleName' --output text
```

It prints pneumovision-ec2. Wait about 15 seconds before the next step, new IAM profiles take a moment to become usable.

## Step 5. Security group and key pair

```bash
VPC_ID=$(aws ec2 describe-vpcs --filters Name=isDefault,Values=true --query 'Vpcs[0].VpcId' --output text)
SG_ID=$(aws ec2 create-security-group --group-name pneumovision-sg \
  --description "PneumoVision web" --vpc-id $VPC_ID --query GroupId --output text)
MY_IP=$(curl -s https://checkip.amazonaws.com)

aws ec2 authorize-security-group-ingress --group-id $SG_ID --protocol tcp --port 80 --cidr 0.0.0.0/0
aws ec2 authorize-security-group-ingress --group-id $SG_ID --protocol tcp --port 443 --cidr 0.0.0.0/0
aws ec2 authorize-security-group-ingress --group-id $SG_ID --protocol tcp --port 22 --cidr $MY_IP/32

aws ec2 create-key-pair --key-name pneumovision-key --key-type ed25519 \
  --query KeyMaterial --output text > pneumovision-key.pem
chmod 400 pneumovision-key.pem
```

SSH is open only to your current IP. If your home IP changes, add the new one with the same command for port 22.

Checkpoint 5:

```bash
aws ec2 describe-security-groups --group-ids $SG_ID \
  --query 'SecurityGroups[0].IpPermissions[].[FromPort,IpRanges[0].CidrIp]' --output table
```

You see 80 and 443 open to 0.0.0.0/0 and 22 open to your IP only. The file pneumovision-key.pem exists and is not empty. Keep it out of git (it is already in .gitignore).

## Step 6. Launch the EC2 instance

```bash
AMI=$(aws ssm get-parameter \
  --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64 \
  --query Parameter.Value --output text)

IID=$(aws ec2 run-instances --image-id $AMI --instance-type t3.large \
  --key-name pneumovision-key --security-group-ids $SG_ID \
  --iam-instance-profile Name=pneumovision-ec2 \
  --block-device-mappings 'DeviceName=/dev/xvda,Ebs={VolumeSize=30,VolumeType=gp3}' \
  --metadata-options HttpTokens=required \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=pneumovision}]' \
  --query 'Instances[0].InstanceId' --output text)
echo $IID
aws ec2 wait instance-status-ok --instance-ids $IID
```

30 GB of disk is needed because the PyTorch image and the build cache are large.

Give the machine a fixed address so the link does not change when you stop and start it:

```bash
ALLOC=$(aws ec2 allocate-address --domain vpc --query AllocationId --output text)
aws ec2 associate-address --instance-id $IID --allocation-id $ALLOC
IP=$(aws ec2 describe-addresses --allocation-ids $ALLOC --query 'Addresses[0].PublicIp' --output text)
echo $IP
```

Checkpoint 6: the wait command returns without error and you have an IP printed. Write it down.

## Step 7. Prepare the machine

```bash
ssh -i pneumovision-key.pem ec2-user@$IP
```

On the server:

```bash
sudo dnf install -y git
git clone https://github.com/Ussefemad1/pneumovision-web.git
cd pneumovision-web
./scripts/ec2_setup.sh
exit
```

Log in again so the docker group applies:

```bash
ssh -i pneumovision-key.pem ec2-user@$IP
```

Checkpoint 7 (on the server):

```bash
docker run --rm hello-world
free -h
df -h /
aws sts get-caller-identity
```

hello-world prints its greeting without sudo. free shows about 8 GB of memory and 2 GB of swap. df shows about 30 GB. The last command shows an Arn containing assumed-role/pneumovision-ec2, which proves the role is attached and no keys are on the machine.

## Step 8. Put the model checkpoint on the machine

Replace the bucket name with yours:

```bash
cd ~/pneumovision-web
./scripts/fetch_checkpoint.sh your-bucket-name
```

Checkpoint 8: the size is 346M and the sha256 matches the hash from Step 1. If the copy fails with Access Denied, the role policy has the wrong bucket name (repeat the put-role-policy part of Step 4).

## Step 9. Build and run

```bash
./scripts/deploy.sh
```

The first build downloads PyTorch for CPU and the RAD-DINO config, so it takes several minutes. The script waits until the model has loaded.

Checkpoint 9a: the script ends with a health line like this, and demo_mode must be false.

```json
{"status":"ok","model":"RAD-DINO ViT-B/14, version B (CLAHE)","demo_mode":false}
```

Checkpoint 9b: verify that the checkpoint matches the model exactly.

```bash
docker exec pneumovision python -m app.check
```

Expected output: missing keys 0, unexpected keys 0, an inference time of a few seconds, and PASS. If it reports missing or unexpected keys, the wrong file was downloaded (for example a ViT-Small checkpoint from the 13Knki5g folder).

Checkpoint 9c:

```bash
docker ps
docker logs --tail 20 pneumovision
```

The container shows Up (healthy) and the log has no tracebacks.

## Step 10. Test from your laptop

```bash
curl http://$IP/api/health
curl -F "file=@some_test_xray.jpg;type=image/jpeg" http://$IP/api/predict | head -c 300
```

Then open http://YOUR_IP in a browser, upload a frontal X-ray and check that the result card shows a label, the probability bar, the CLAHE image and the Grad-CAM map.

Checkpoint 10: try two or three images from the test split where you know the label. The probabilities should be in line with what the notebook printed for the same images in section 12. Also try uploading a PDF to confirm the page shows a clear error instead of crashing.

## Step 11 (optional). HTTPS with a domain

Browsers mark plain http as Not secure. If you have a domain (or a free subdomain from a DNS service), create an A record pointing to your Elastic IP, wait until it resolves, then on the server:

```bash
cd ~/pneumovision-web
DOMAIN=pneumovision.example.com ./scripts/deploy.sh
```

Caddy gets and renews a Let's Encrypt certificate by itself.

Checkpoint 11: https://your-domain opens with a padlock, and http://your-domain redirects to it.

## Updating the site

Push your changes to GitHub, then on the server:

```bash
cd ~/pneumovision-web
./scripts/deploy.sh
```

Add DOMAIN=... in front if you use HTTPS. To switch to another checkpoint, upload it to the same S3 key, run fetch_checkpoint.sh again and redeploy.

## Costs and safety

1. Create a monthly budget in the Billing console (for example 10 USD) with an email alert.
2. Stop the instance when you are not using it: aws ec2 stop-instances --instance-ids $IID. You still pay a little for the disk and for the Elastic IP while the instance is stopped.
3. Never commit pneumovision-key.pem or any AWS keys.
4. Keep port 22 restricted to your own IP.

## Troubleshooting

| Problem | Fix |
|---|---|
| Health never becomes ok | docker logs pneumovision. Out of memory means the instance is too small, use t3.large. |
| Error loading microsoft/rad-dino | The build could not reach huggingface.co. Rebuild with docker build --no-cache -t pneumovision:latest . |
| Access Denied on aws s3 cp | Bucket name in the role policy is wrong, or the file is not under checkpoints/ |
| Page does not open | Check port 80 in the security group and that docker ps shows 0.0.0.0:80->8000 |
| SSH times out | Your IP changed. Add the new IP for port 22, or connect with Session Manager from the EC2 console |
| Prediction takes too long | First request after start is slower. On t3.medium expect a few more seconds. |

## Tear everything down

When the project is graded and you no longer need it:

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

Checkpoint: the EC2 console shows the instance as terminated and Elastic IPs is empty.
